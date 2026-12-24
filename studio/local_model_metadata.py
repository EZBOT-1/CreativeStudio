"""Read-only, bounded GGUF / Safetensors header and ONNX declaration checks."""
import json
import struct

GGUF_CAP=8*1024**2
SAFE_CAP=4*1024**2
TEXT_ARCHITECTURES={'llama','gemma','gemma2','qwen2','qwen3','phi3'}
_GGUF_SIZES={0:1,1:1,2:2,3:2,4:4,5:4,6:4,7:1,10:8,11:8,12:8}
_METADATA={'general.architecture','general.file_type','split.count','tokenizer.ggml.model'}
_DTYPE={'BOOL':1,'U8':1,'I8':1,'I16':2,'U16':2,'F16':2,'BF16':2,'I32':4,'U32':4,'F32':4,
        'I64':8,'U64':8,'F64':8,'F8_E4M3':1,'F8_E5M2':1}


class HeaderError(ValueError):
    pass


class Reader:
    def __init__(self,path,cap):
        self.file=path.open('rb')
        self.file_size=path.stat().st_size
        self.limit=min(self.file_size,cap)

    def __enter__(self):return self
    def __exit__(self,*args):self.file.close()

    def take(self,n):
        if n<0 or self.file.tell()+n>self.limit:
            raise HeaderError('Header is truncated or exceeds the inspection limit.')
        data=self.file.read(n)
        if len(data)!=n:
            raise HeaderError('Model header changed or ended during inspection.')
        return data

    def skip(self,n):
        if n<0 or self.file.tell()+n>self.limit:
            raise HeaderError('Header is truncated or exceeds the inspection limit.')
        self.file.seek(n,1)

    def number(self,fmt):
        return struct.unpack('<'+fmt,self.take(struct.calcsize('<'+fmt)))[0]

    def varint(self):
        value=0
        for shift in range(0,70,7):
            byte=self.take(1)[0]
            value|=(byte&127)<<shift
            if not byte&128:
                return value
        raise HeaderError('Invalid protobuf varint.')

    def string(self,keep=False,max_length=None):
        length=self.number('Q')
        if max_length is not None and length>max_length:
            raise HeaderError('GGUF metadata field is too long.')
        if keep:
            return self.take(length).decode('utf-8')
        self.skip(length)


def gguf(path):
    with Reader(path,GGUF_CAP) as source:
        if source.take(4)!=b'GGUF':
            raise HeaderError('GGUF magic header missing.')
        version=source.number('I');tensors=source.number('Q');count=source.number('Q')
        if version not in (2,3) or not 1<=tensors<=1_000_000 or not 1<=count<=4096:
            raise HeaderError('Unsupported GGUF version or invalid header count.')
        values={}
        for _ in range(count):
            key=source.string(True,1024)
            dtype=source.number('I')
            keep=key in _METADATA
            if keep and key in values:
                raise HeaderError('Duplicate GGUF architecture metadata.')
            if dtype==8:
                value=source.string(keep,256 if keep else None)
            elif dtype==9 and not keep:
                subtype=source.number('I');length=source.number('Q')
                if length>1_000_000:raise HeaderError('GGUF metadata array exceeds bounds.')
                if subtype in _GGUF_SIZES:source.skip(length*_GGUF_SIZES[subtype])
                elif subtype==8:
                    for i in range(length):source.string()
                else:raise HeaderError('Unsupported GGUF metadata array type.')
                value=None
            elif dtype in _GGUF_SIZES:
                if keep:
                    if dtype not in (0,2,4,10):raise HeaderError('Invalid GGUF metadata field type.')
                    value=source.number({0:'B',2:'H',4:'I',10:'Q'}[dtype])
                else:
                    source.skip(_GGUF_SIZES[dtype]);value=None
            else:
                raise HeaderError('Unsupported GGUF metadata type.')
            if keep:values[key]=value
        # Verify a tensor descriptor is present. This never reads tensor bytes
        # or claims full tensor-table and model validity.
        source.string(True,1024)
        dimensions=source.number('I')
        if not 1<=dimensions<=4 or any(not source.number('Q') for _ in range(dimensions)):
            raise HeaderError('Invalid first GGUF tensor descriptor.')
        source.number('I');source.number('Q')
        if source.file.tell()>=source.file_size:
            raise HeaderError('No tensor payload is present.')
        architecture=values.get('general.architecture')
        tokenizer=values.get('tokenizer.ggml.model')
        if not isinstance(architecture,str) or not architecture:
            raise HeaderError('No declared GGUF architecture.')
        return {'format':'GGUF','version':version,'architecture':architecture,
                'file_type':values.get('general.file_type'),'tensors':tensors,
                'text_candidate':architecture in TEXT_ARCHITECTURES and isinstance(tokenizer,str) and tokenizer.casefold() not in ('','none'),
                'sharded':bool(values.get('split.count',0)>1) if type(values.get('split.count',0)) is int else True}


def safetensors(path):
    with Reader(path,SAFE_CAP+8) as source:
        length=source.number('Q')
        if not 2<=length<=SAFE_CAP:raise HeaderError('Safetensors header exceeds the inspection limit.')
        raw=source.take(length)
        if not raw.startswith(b'{'):raise HeaderError('Invalid Safetensors JSON header.')
        def unique(pairs):
            out={}
            for key,value in pairs:
                if key in out:raise HeaderError('Duplicate Safetensors header key.')
                out[key]=value
            return out
        data=json.loads(raw,object_pairs_hook=unique)
        if not isinstance(data,dict) or not data:raise HeaderError('Invalid Safetensors header.')
        metadata=data.pop('__metadata__',{})
        if not isinstance(metadata,dict):raise HeaderError('Invalid Safetensors metadata.')
        size=source.file_size-8-length
        ranges=[]
        for value in data.values():
            if not isinstance(value,dict):raise HeaderError('Invalid Safetensors tensor declaration.')
            offsets=value.get('data_offsets')
            shape=value.get('shape')
            dtype=value.get('dtype')
            if (not isinstance(offsets,list) or len(offsets)!=2 or any(type(i) is not int for i in offsets)
                or not 0<=offsets[0]<=offsets[1]<=size or not isinstance(shape,list) or len(shape)>64
                or any(type(d) is not int or not 0<=d<=2**63-1 for d in shape) or not isinstance(dtype,str)):
                raise HeaderError('Invalid Safetensors shape or offsets.')
            if dtype in _DTYPE:
                elements=1
                for dim in shape:elements*=dim
                if offsets[1]-offsets[0]!=elements*_DTYPE[dtype]:
                    raise HeaderError('Safetensors byte count disagrees with its declared dtype or shape.')
            ranges.append(tuple(offsets))
        end=0
        for first,last in sorted(ranges):
            if end!=first:raise HeaderError('Safetensors tensor ranges overlap or contain gaps.')
            end=last
        if not ranges or end!=size:raise HeaderError('Safetensors payload size is inconsistent.')
        architecture=metadata.get('modelspec.architecture','')
        return {'format':'Safetensors','architecture':architecture[:100] if isinstance(architecture,str) else '',
                'tensors':len(ranges),'text_candidate':False,'version':None,'file_type':None,'sharded':False}


def onnx(path):
    # Best-effort bounded protobuf declaration check; never parse GraphProto,
    # tensor payloads, or external-data locations. ONNX has no magic bytes.
    with Reader(path,65536) as source:
        version=None
        for _ in range(32):
            field=source.varint()
            number,wire=field>>3,field&7
            if number==1 and wire==0:
                version=source.varint()
            elif wire==0:source.varint()
            elif wire==1:source.skip(8)
            elif wire==5:source.skip(4)
            elif wire==2:
                length=source.varint()
                if number==7 and isinstance(version,int) and 1<=version<=128 and 0<length<=source.file_size-source.file.tell():
                    return {'format':'ONNX declaration','version':version,'architecture':'','tensors':None,'file_type':None,'text_candidate':False,'sharded':False}
                source.skip(length)
            else:break
    raise HeaderError('ONNX ModelProto declaration was not verified in the bounded prefix.')

